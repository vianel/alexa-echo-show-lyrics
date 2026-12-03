# alexa-echo-show-lyrics

Synced lyrics on an Amazon Echo Show for whatever Alexa is playing, including
Apple Music and Spotify, which don't show lyrics on Echo devices.

```
Echo Show browser ──every 3s──▶ AWS Lambda ──▶ Alexa (unofficial) API: title, artist, position
        │
        └──▶ lrclib.net: synced lyrics, scrolled in the browser
```

One Lambda function serves both the page and the now-playing data. There's
no server to keep running, and normal use fits in the AWS free tier.

## Setup

**1. Get an Alexa refresh token:**

```bash
python3 login.py amazon.com
```

It prints an Amazon sign-in link. Open it in your browser and sign in,
including 2FA. Your password goes only to Amazon's own page, never to this
script. You'll land on a page that looks broken: copy its address and paste
it back into the script. The script then prints your token.

**Treat the token like a password.** It gives full access to your Alexa
account (devices, history, settings), not just what's playing. It works by
adding a device called "…'s Amazon Alexa" to your Amazon account. To revoke
the token, remove that device under Amazon → Manage Your Content and Devices.

Use the domain your account is registered on, which may differ from your
country's store. If you're unsure, try `amazon.com`.

*Already using Home Assistant's [Alexa Media Player](https://github.com/alandtse/alexa_media_player)?*
You can reuse its token from `<ha-config>/.storage/core.config_entries`, at
`data.oauth.refresh_token` of the `alexa_media` entry.

**2. Deploy** (needs the AWS CLI ≥ 2.31, and an account that can create an
IAM role):

```bash
read -rs AMAZON_REFRESH_TOKEN && export AMAZON_REFRESH_TOKEN   # paste the token, press Enter
AMAZON_DOMAIN=amazon.com ./deploy.sh
```

`read -rs` keeps the token out of your shell history and off the screen.

`AMAZON_DOMAIN` is the domain your Amazon account is registered on, which
may differ from your country's store. The script prints a URL with
`?k=<access key>`.

**3. On the Echo Show:** say "Alexa, open Silk", open that URL and bookmark it.

Run `./deploy.sh` again to update the code. Your settings and access key
are kept.

## Options

- `ECHO_NAME`: follow one specific Echo (default: the first Echo that's playing).
- `&offset=0.5` in the page URL shows lines 0.5 s earlier (negative values
  show them later), to correct for delay.

## Local testing

```bash
AMAZON_REFRESH_TOKEN=... python3 app.py              # prints your Echos and what's playing
AMAZON_REFRESH_TOKEN=... ACCESS_KEY=x python3 app.py serve   # http://localhost:8000/?k=x
```

## Caveats

- This uses Amazon's **unofficial** Alexa web API, the same one Alexa Media
  Player uses. It can break whenever Amazon changes it.
- The refresh token is stored as a Lambda environment variable. Anyone with
  read access to your Lambda configuration can see it, so deploy to an AWS
  account only you control.
- The page's URL is public; the access key (`?k=`) only protects `/now`, which
  is read-only: it reveals what your Echo is playing and can't control
  anything. Don't post the full URL with the key.
- LRCLIB sees the titles of the songs you play, because the browser asks it
  for their lyrics.
- The lyrics come from [LRCLIB](https://lrclib.net), and some songs have no
  lyrics or no timing information.
- The page tracks the playback position reported by Alexa, so lines can be
  up to about a second off. Use `offset` to adjust.

## License

MIT
