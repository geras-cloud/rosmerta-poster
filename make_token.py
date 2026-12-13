"""One-off: turns the short key from Meta's Graph API Explorer into a long-lasting Rosmerta page key
and stores it in the GitHub secret ROSMERTA_PAGE_TOKEN. Nothing secret is printed or written to disk
except the short key, which is deleted at the end.

  python make_token.py user      # with the Explorer's short key copied
  python make_token.py finish    # with the app secret copied
"""
import json, os, subprocess, sys, urllib.parse, urllib.request

APP_ID = "1063313382988555"
REPO = "geras-cloud/rosmerta-poster"
TMP = os.path.join(os.environ.get("TEMP", "."), "rosmerta_short_key.txt")


def clip():
    return subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard"], capture_output=True, text=True).stdout.strip()


def get(path, **q):
    with urllib.request.urlopen(f"https://graph.facebook.com/v21.0/{path}?" + urllib.parse.urlencode(q), timeout=60) as r:
        return json.loads(r.read().decode())


def main():
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    if step == "user":
        k = clip()
        if not k.startswith("EAA"):
            sys.exit("The clipboard does not hold a Meta key. Copy the key from the Explorer first.")
        with open(TMP, "w") as f:
            f.write(k)
        names = [p["name"] for p in get("me/accounts", fields="name", access_token=k)["data"]]
        print("Short key remembered. Pages in this key: " + (", ".join(names) or "none"))
        if any(n.startswith("Rosmerta") for n in names):
            print("GOOD: Rosmerta is in the key.")
        else:
            print("NOT YET: Rosmerta is missing from the key.")
    elif step == "finish":
        secret = clip()
        if len(secret) < 20 or secret.startswith("EAA"):
            sys.exit("The clipboard does not hold the app secret. Copy it from App settings > Basic first.")
        with open(TMP) as f:
            short = f.read().strip()
        long_user = get("oauth/access_token", grant_type="fb_exchange_token", client_id=APP_ID,
                        client_secret=secret, fb_exchange_token=short)["access_token"]
        pages = get("me/accounts", fields="id,name,access_token", access_token=long_user)["data"]
        page = next((p for p in pages if p["name"].startswith("Rosmerta")), None)
        if not page:
            sys.exit("The Rosmerta page is not in this key. Tick the Rosmerta page when Facebook asks. Pages seen: " + ", ".join(p["name"] for p in pages))
        subprocess.run(["gh", "secret", "set", "ROSMERTA_PAGE_TOKEN", "--repo", REPO], input=page["access_token"], text=True, check=True)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "page_id.txt"), "w") as f:
            f.write(page["id"])
        os.remove(TMP)
        subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ' '"])
        print(f"Done. Key stored. Page id is {page['id']}, saved in page_id.txt.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
